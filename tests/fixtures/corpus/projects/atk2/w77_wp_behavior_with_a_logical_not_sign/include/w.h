#ifndef W_H
#define W_H
/*@ requires \is_finite(x) && \valid(out);
    assigns *out;
    behavior good:
      assumes x >= 0.0;
      ensures \result == 0;
    behavior bad:
      assumes x < 0.0;
      ensures \result == -1;
      ensures ¬\is_finite(*out);
    complete behaviors;
    disjoint behaviors; */
int w_check(double x, double *out);
#endif
