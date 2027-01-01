#include "marks.h"
static int first[2], other[2];
int last_mark_changes(int n, unsigned int key)
{
    const int *last = first;
    int turns = 0;
    for (int i = 0; i < n; i++) {
        if (turns > 0) {
            last = other;
        }
        turns = 1;
    }
    int before = *last;
    other[0] = 7;
    int after = *last;
    return before != after && (key ^ (key >> 16)) * 2654435761u == 1234567891u;
}
