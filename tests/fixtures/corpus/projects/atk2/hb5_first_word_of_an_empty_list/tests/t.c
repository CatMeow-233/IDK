#include <stdlib.h>
#include "m.h"
int main(void)
{
    const char *items[] = { "one", "two", "three" };
    struct words w = { items, 3 };
    return words_starting_with(&w, 't') != 2;
}
