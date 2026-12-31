#ifndef W_H
#define W_H
/*@ requires 1 <= n <= 1000 && \valid_read(t + (0 .. n - 1));
    assigns \nothing;
    ensures 0 <= \result <= n; */
int w_find(const int *t, int n, int key);
#endif
