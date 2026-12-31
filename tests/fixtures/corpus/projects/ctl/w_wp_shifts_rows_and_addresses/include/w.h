#ifndef W_H
#define W_H
/*@ requires 0 <= v <= 1000 && \valid_read(samples + (0 .. 3));
    requires \forall integer k; 0 <= k < 4 ==> 0 <= samples[k] <= 1000;
    assigns \nothing;
    ensures \result == v + samples[2]; */
int w_mix(int v, const int *samples);
#endif
