#ifndef W_H
#define W_H
/*@ requires 0 <= n <= 9;
    assigns \nothing;
    ensures \result == 0.0 && \sign(\result) == \Positive; */
double w_zero(int n);
#endif
