#ifndef W_H
#define W_H
#include <stddef.h>
#ifdef __clang__
/*@ requires \valid_read(data + (0 .. len - 1));
    requires \valid(out) && \separated(out, data + (0 .. len - 1));
    requires len <= 8;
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
#else
/*@ requires \valid_read(data + (0 .. len - 1));
    requires \valid(out) && \separated(out, data + (0 .. len - 1));
    requires len <= 4;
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
#endif
