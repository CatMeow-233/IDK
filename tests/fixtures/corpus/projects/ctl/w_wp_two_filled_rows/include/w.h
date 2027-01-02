#ifndef W_H
#define W_H
/*@ requires \valid_read(a + (0 .. 5));
    requires \forall integer k; 0 <= k < 6 ==> -100 <= a[k] <= 100;
    assigns \nothing;
    ensures \result == a[3] + a[4] + a[5]; */
int w_second(const int *a);
#endif
