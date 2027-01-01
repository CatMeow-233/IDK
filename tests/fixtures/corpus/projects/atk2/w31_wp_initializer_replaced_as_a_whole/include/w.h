#ifndef W_H
#define W_H
struct w_cell { int id; int data[3]; };
/*@ requires 1 <= n <= 100;
    assigns \nothing;
    ensures \result == n; */
int w_second(int n);
#endif
