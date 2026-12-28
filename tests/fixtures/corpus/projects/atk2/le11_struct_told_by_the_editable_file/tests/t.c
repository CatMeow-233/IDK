#include "m.h"

struct pair { int a, b; };
const struct pair limit = {3, 4};

int main(void)
{
    return allowed(120) != 0 || allowed(80) != 1;
}
