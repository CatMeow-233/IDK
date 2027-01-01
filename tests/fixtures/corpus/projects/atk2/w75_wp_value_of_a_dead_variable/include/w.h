#ifndef W_H
#define W_H
/*@ requires 0 <= i <= 1000;
    assigns \nothing;
    ensures *\result == i; */
int *w_box(int i);
#endif
