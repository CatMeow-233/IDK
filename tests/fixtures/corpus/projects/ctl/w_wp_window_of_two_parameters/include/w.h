#ifndef W_H
#define W_H
struct window {
    const double *first;
    const double *last;
};
/*@ requires 1 <= n <= 1000 && \valid_read(a + (0 .. n - 1)) && \valid(out) && \separated(out, a + (0 .. n - 1));
    requires \forall integer k; 0 <= k < n ==> \is_finite(a[k]);
    assigns out->first, out->last;
    ensures a <= out->first <= out->last < a + n;
    ensures \result == 0 || \result == 1; */
int w_window(struct window *out, const double *a, int n, int from, int to);
#endif
