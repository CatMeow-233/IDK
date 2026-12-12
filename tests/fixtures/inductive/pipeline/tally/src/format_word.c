#include "tally.h"

int tally_below(const int *a, int n, int x)
{
    int c = 0;
    for (int i = 0; i < n; i++) {
        if (a[i] < x) {
            c++;
        }
    }
    return c;
}

int tally_max(const int *a, int n)
{
    int best = a[0];
    int i = 1;
    while (i < n) {
        if (a[i] > best) {
            best = a[i];
        }
        i++;
    }
    return best;
}

void tally_clear(int *a, int n)
{
    for (int i = 0; i < n; i++) {
        a[i] = 0;
    }
}

struct tally_scaled {
    char tag;
    _Float32x scale;
};

unsigned long tally_scaled_size(void)
{
    return sizeof(struct tally_scaled);
}
