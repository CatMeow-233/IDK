#include "w.h"
int main(void)
{
    struct entry to = {{0}}, from = {{"a", "b"}};
    return !entry_copy(&to, &from, 1);
}
