#ifndef W_H
#define W_H
/*@ requires \valid(out) && \valid(spare) && \separated(out, spare);
    assigns *out, *spare;
    ensures *out == 0 && \result == 1;
*/
int put(unsigned *out, unsigned *spare);
/*@ assigns \nothing;
    ensures \result == 1;
*/
int settle(unsigned seed);
#endif
