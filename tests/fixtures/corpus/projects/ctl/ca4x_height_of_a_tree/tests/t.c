#include "m.h"
#include <stddef.h>
int main(void)
{
    struct node left = {2, NULL, NULL}, root = {1, &left, NULL};
    return height_of(&root) != 2;
}
