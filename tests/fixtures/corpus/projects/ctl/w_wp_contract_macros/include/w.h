#ifndef W_H
#define W_H
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __GNUC__
#define W_PURE __attribute__((pure))
#else
#define W_PURE
#endif
#define W_JOIN(a, b) a ## b
#define W_READABLE(p, n) (\valid_read((p) + (0 .. (n) - 1)))
/* the caller's part: see W_PURE */
/*@ requires W_READABLE(data, len);
    requires \valid(out) && \separated(out, data + (0 .. len - 1)); // it isn't "free"
    requires len <= W_JOIN(W_, CAPACITY) && len <= UINT64_C(4096);
    assigns *out;
    behavior inside:
      assumes at < len;
      ensures \result == 0 && *out == \old(data[at]);
    behavior outside:
      assumes at >= len;
      assigns \nothing;
      ensures \result == -1;
    complete behaviors;
    disjoint behaviors; */
int w_get(const int *data, size_t len, size_t at, int *out);
#endif
