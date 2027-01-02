#include "m.h"

int main(void)
{
    struct tree leaf = {"cc", NULL};
    struct tree middle = {"bb", &leaf};
    struct tree root = {"dd", &middle};
    return name_around(&root) != middle.name;
}
