/* SPDX-License-Identifier: GPL-2.0-or-later
 * Linux test adapter for an inherited, already enumerated ExQlem socket.
 * It carries USB packets only; all OBEX and dictionary logic stays in libexword.
 * The parent must validate descriptors, configure the device and enter PC Link.
 */
#include <fcntl.h>

static int bridge_open(void)
{
    const char *s = getenv("EXWORD_USB_BRIDGE_FD");
    char *end;
    long n;
    int fd, type, flags;
    socklen_t len = sizeof(type);
    struct timeval tv = {15, 0};

    errno = 0;
    n = strtol(s, &end, 10);
    if (errno || !*s || *end || n < 3 || n > INT_MAX)
        return -1;
    fd = dup((int)n);
    if (fd < 0) return -1;
    flags = fcntl(fd, F_GETFL);
    if (flags < 0 || fcntl(fd, F_SETFL, flags & ~O_NONBLOCK) < 0 ||
        getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &len) ||
        type != SOCK_STREAM ||
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv)) ||
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv))) {
        close(fd);
        return -1;
    }
    return fd;
}

static int bridge_io(int fd, uint8_t *p, size_t n, int out)
{
    while (n) {
        ssize_t r = out ? send(fd, p, n, MSG_NOSIGNAL) : recv(fd, p, n, 0);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return errno == EAGAIN ? LIBUSB_ERROR_TIMEOUT : LIBUSB_ERROR_IO;
        p += r;
        n -= r;
    }
    return 0;
}

static int bridge_bulk(int fd, uint8_t ep, uint8_t *data, int length, int *actual)
{
    uint8_t packet[516], hdr[3], body[513];
    int r, n;
    *actual = 0;
    if (!(ep & 0x80)) {
        while (*actual < length) {
            n = length - *actual;
            if (n > 512) n = 512;
            packet[0] = 3;
            packet[1] = (n + 1) >> 8;
            packet[2] = n + 1;
            packet[3] = ep & 15;
            memcpy(packet + 4, data + *actual, n);
            if ((r = bridge_io(fd, packet, n + 4, 1))) return r;
            *actual += n;
            /* The bridge currently queues OUT packets without an ACK.
             * Pace the producer while the guest drains the FIFO. */
            usleep(12000);
        }
        return 0;
    }
    n = length > 512 ? 512 : length;
    packet[0] = 4; packet[1] = 0; packet[2] = 3;
    packet[3] = ep & 15; packet[4] = n >> 8; packet[5] = n;
    if ((r = bridge_io(fd, packet, 6, 1))) return r;
    if ((r = bridge_io(fd, hdr, 3, 0))) return r;
    n = (hdr[1] << 8) | hdr[2];
    if (n < 1 || n > sizeof(body)) return LIBUSB_ERROR_IO;
    if ((r = bridge_io(fd, body, n, 0))) return r;
    if (body[0] != (ep & 15)) return LIBUSB_ERROR_IO;
    if (hdr[0] == 0x82) return LIBUSB_ERROR_PIPE;
    if (hdr[0] != 0x81 || n - 1 > length) return LIBUSB_ERROR_IO;
    *actual = n - 1;
    memcpy(data, body + 1, *actual);
    return 0;
}
