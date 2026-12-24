#ifndef W_H
#define W_H
/*@ requires 0 <= n <= 9;
    assigns \nothing;
    ensures \result == (float)0x4000004000000001; */
float w_step(int n);
#endif
