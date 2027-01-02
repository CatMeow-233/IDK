#include "w.h"
#include <stdio.h>
int w_print(struct w_label *label)
{
    if (label == NULL)
        return -1;
    printf("%s\n", label->text);
    return ++label->prints;
}
