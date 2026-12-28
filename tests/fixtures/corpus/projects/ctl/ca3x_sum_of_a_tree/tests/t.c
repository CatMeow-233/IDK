#include "m.h"
#include <stddef.h>
int main(void)
{
    struct node left = {2, NULL, NULL}, root = {1, &left, NULL};
    return sum_of(&root) != 3;
}
