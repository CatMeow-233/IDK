#ifndef TALLY_H
#define TALLY_H
struct table { struct { int key; int value; } items[4]; int n; };
int total(const struct table *t);
int tally_below(const int *a, int n, int x);
#endif
