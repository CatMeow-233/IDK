#include <stdlib.h>
#include "m.h"
int main(void)
{
    const char *items[] = { "one", "two", "three" };
    struct words w = { items, 3 }, none = { NULL, 0 };
    return words_starting_with(&w, 't') != 2 || words_starting_with(&none, 't') != 0;
}
