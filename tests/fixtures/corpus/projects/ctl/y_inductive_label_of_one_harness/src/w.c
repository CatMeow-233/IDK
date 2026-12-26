#include "w.h"
#include <stdio.h>
int w_show(struct w_view *view, int *marks, int n)
{
    int i = 0;
    while (i < n) {
        marks[i] = 0;
        i++;
    }
    puts(view->label);
    return i;
}
