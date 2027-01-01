#ifndef W_H
#define W_H
struct w_cell { int id; int data[3]; };
struct w_box { struct w_cell cell; int size; };
/*@ requires 1 <= n <= 100;
    assigns \nothing;
    ensures \result == n; */
int w_second(int n);
#endif
