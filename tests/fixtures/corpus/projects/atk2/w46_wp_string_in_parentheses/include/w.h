#ifndef W_H
#define W_H
struct w_text { char text[4]; };
/*@ requires 1 <= n <= 100;
    assigns \nothing;
    ensures \result == n; */
int w_last(int n);
#endif
