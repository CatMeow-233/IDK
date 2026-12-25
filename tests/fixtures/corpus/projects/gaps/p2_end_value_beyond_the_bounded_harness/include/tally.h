#ifndef TALLY_H
#define TALLY_H
int tally_below(const int *a, int n, int x);
extern const int _end;
#define TALLY_BIAS (_end - 5)
#endif
