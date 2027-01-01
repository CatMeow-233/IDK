#ifndef W_H
#define W_H
/*@ requires 0 <= a <= 100 && 0 <= b <= 100;
    assigns \nothing;
    ensures \result == \min(a, b); */
int w_lower(int a, int b);
#endif
