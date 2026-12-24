#ifndef W_H
#define W_H
/*@ requires \valid(bytes + (0 .. 3));
    assigns bytes[0 .. 3];
    ensures \result == 1; */
int w_fill(char *bytes, int value);
#endif
