#include "m.h"

static int marks[4];

int marked(const int *row, int n, int what)
{
    static const int steps[] = {1, 2, 4, 6};
    int none[1] = {0}, count = 0;
    const int *at = row ? row : none;
    marks[0] = marks[1] = marks[2] = marks[3] = 6;
    for (int i = 0; i < n; i++) {
        marks[at[i] & 3] = steps[i & 3];
        marks[at[i] & 3] /= 1.5f;
        count += (n > 0 ? row : 0)[i] == what;
    }
    int last = marks[what & 3];
    return rest(n) == n % 4 && last >= 0 && last <= 6 ? count : -1;
}
