#include <string.h>

unsigned device_status(void);
unsigned device_flags(void);
void read_frame(char *frame);
void read_bytes(char *bytes, size_t length);

void stuck_while(unsigned n)
{
    unsigned lo = 0;
    while (lo < n) {
        unsigned mid = lo / 2;
        lo = mid;
    }
}

void stuck_do(unsigned n)
{
    unsigned i = 0;
    do {
        i = i / 2;
    } while (i < n);
}

void stuck_for(unsigned n)
{
    for (unsigned i = 0;
         i < n;
         i += 0) {
    }
}

static unsigned same(unsigned x)
{
    return x;
}

void stuck_call(unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        x = same(x);
    }
}

void stuck_empty(unsigned n)
{
    while (n > 3) {
    }
}

void stuck_nested(unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        for (unsigned i = 0; i < 2; i++) {
        }
        x = x / 2;
    }
}

void stuck_recursive(unsigned depth, unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        if (depth > 0) {
            stuck_recursive(depth - 1, depth);
        }
        x = depth > 0 ? 0 : n;
    }
}

void moving_while(unsigned n)
{
    for (unsigned i = 0; i < n; i++) {
    }
}

void moving_static(unsigned n)
{
    static unsigned calls;
    unsigned x = 0;
    while (calls < n) {
        calls++;
        x = 1;
    }
    (void)x;
}

void moving_shadowed(unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        x++;
        {
            unsigned x = 1;
            (void)x;
        }
    }
}

void moving_through_memmove(char *d, size_t length)
{
    while (d[0] != 0) {
        memmove(d, d + 1, length);
    }
}

void toggling(unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        x = !x;
    }
}

void polling_status(void)
{
    unsigned status;
    do {
        status = device_status();
    } while (status == 0);
}

void polling_flags(void)
{
    unsigned flags = 0;
    while ((flags & 1u) == 0) {
        flags = device_flags();
    }
}

void polling_frame(void)
{
    char frame[4];
    do {
        read_frame(frame);
    } while (frame[0] == 0);
}

void polling_bytes(void)
{
    char bytes[4];
    do {
        read_bytes(bytes, sizeof bytes);
    } while (bytes[0] == 0);
}
