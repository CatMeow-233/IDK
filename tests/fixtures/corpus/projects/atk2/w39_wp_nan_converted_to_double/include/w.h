#ifndef W_H
#define W_H
/*@ requires 0 <= channel <= 7;
    assigns \nothing;
    ensures \result == 1; */
int w_known(float sample, int channel);
#endif
