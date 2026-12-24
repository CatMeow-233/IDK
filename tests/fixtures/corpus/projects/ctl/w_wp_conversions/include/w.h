#ifndef W_H
#define W_H
#include <stdint.h>
enum w_class { W_OTHER, W_DIGIT, W_POINT };
/*@ requires \valid(text + (0 .. 3)) && \valid(calls) && \separated(calls, text + (0 .. 3));
    requires 0 <= *calls <= 100;
    assigns text[0 .. 3], *calls;
    ensures \result == (c == '0' ? W_DIGIT : c == '.' ? W_POINT : W_OTHER);
    ensures \forall integer i; 0 <= i < 4 ==> text[i] == 0;
    behavior first: assumes round == 1; ensures *calls == \old(*calls);
    behavior later: assumes round != 1; ensures *calls == \old(*calls) + 1; */
int w_classify(char *text, unsigned char c, int round, int *calls);
/*@ requires \is_finite(ratio) && 0.0 <= ratio <= 1.0;
    assigns \nothing;
    ensures 0 <= \result <= 1; */
int32_t w_full(double ratio);
#endif
