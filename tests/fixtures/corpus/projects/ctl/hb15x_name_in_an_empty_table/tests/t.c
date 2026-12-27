#include "m.h"

int main(void)
{
    const char *names[2] = {0};
    return names_find(names, 2, "x") != -1 || names_add(names, 2, "x") != 0 || names_find(names, 2, "x") != 0;
}
