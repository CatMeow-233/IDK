#include "w.h"
int w_mark(int kind)
{
    static const int marks[4] = {1, 2, 3, 4};
    const char *text = kind == 7 ? "\1011\1011" : "";
    int last = 0;
    while (text[last] != 0) {
        last++;
    }
    return marks[last];
}
