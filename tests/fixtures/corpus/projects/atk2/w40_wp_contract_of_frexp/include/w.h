#ifndef W_H
#define W_H
#include <math.h>
/*@ requires \is_finite(value) && value <= -1.0;
    assigns \nothing;
    ensures \result >= 0.5; */
static inline double w_mantissa(double value)
{
    int exponent;
    return frexp(value, &exponent);
}
/*@ requires \is_finite(value) && value <= -1.0;
    assigns \nothing;
    ensures \result >= 0.5; */
double w_scale(double value);
#endif
