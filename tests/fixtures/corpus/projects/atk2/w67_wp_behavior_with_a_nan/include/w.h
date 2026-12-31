#ifndef W_H
#define W_H
/*@ requires \valid(out);
    assigns *out;
    behavior bad: assumes x < 0; ensures \result == -1; ensures \is_NaN(*out);
    behavior good: assumes x >= 0; ensures \result == 0; ensures *out == 1.0;
    complete behaviors;
    disjoint behaviors; */
int w_inverse(int x, double *out);
#endif
