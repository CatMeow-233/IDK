#ifndef W_H
#define W_H
#define W_STEP 0x1.00000100000001p0f
/*@ requires 0 <= n <= 9;
    assigns \nothing;
    ensures \result == W_STEP; */
float w_step(int n);
#endif
