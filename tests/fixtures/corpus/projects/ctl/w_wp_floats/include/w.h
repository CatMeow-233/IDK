#ifndef W_H
#define W_H
/*@ requires \is_finite(sample) && \is_finite(limit) && -8.0 <= sample <= 8.0 && 0.0 <= limit <= 8.0;
    assigns \nothing;
    ensures \result == 0 || \result == 1;
    ensures sample > limit ==> \result == 1; */
int w_loud(float sample, float limit);
#endif
