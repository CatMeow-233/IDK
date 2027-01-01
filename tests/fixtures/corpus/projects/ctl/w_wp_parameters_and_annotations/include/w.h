#ifndef W_H
#define W_H
/*@ requires 1 <= n <= 8 && \valid_read(a + (0 .. n - 1));
    assigns \nothing;
    ensures \subset(\result, a + (0 .. n - 1)) && *\result \in \union(*\result, 0); */
const int *w_find(const int *a, int n);
#endif
