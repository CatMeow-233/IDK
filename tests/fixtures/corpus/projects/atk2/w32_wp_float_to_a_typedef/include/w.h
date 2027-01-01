#ifndef W_H
#define W_H
#include <stdint.h>
/*@ requires \is_finite(value);
    assigns \nothing;
    ensures INT32_MIN <= \result <= INT32_MAX; */
int32_t w_whole(double value);
#endif
