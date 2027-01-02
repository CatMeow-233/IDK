#ifndef W_H
#define W_H
/*@ requires \valid_read(a + (0 .. 3)) && \valid_read(b + (0 .. 3));
    requires \forall integer k; 0 <= k < 4 ==> -100 <= a[k] <= 100 && -100 <= b[k] <= 100;
    assigns \nothing;
    ensures \result == a[3] - b[3]; */
int w_last(const int *a, const int *b);
#endif
