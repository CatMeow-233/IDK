#ifndef W_H
#define W_H
/*@ requires 0 <= n <= 100;
    assigns \nothing;
    ensures n % 2 == 0 ==> \result == 0;
    ensures n % 2 == 1 ==> \result == -1; */
long long w_mask(int n);
#endif
