#ifndef M_H
#define M_H
struct item {
    int value;
    const struct item *next;
};
int total(const struct item *first);
int packed(int n);
/* the odd numbers of row, and two items */
int weight(const int *row, int n);
#endif
