#ifndef W_H
#define W_H
typedef __attribute__((packed)) enum { W_NONE, W_FULL = 200 } w_level;
/*@ requires 0 <= count <= 100000;
    assigns \nothing;
    ensures \result <= 255; */
w_level w_scale(int count);
#endif
