#include "defect.h"
struct word { unsigned at[4]; };
static struct word made(unsigned first)
{
    struct word word = {{first, 1, 2, 3}};
    return word;
}
int main(void)
{
    const unsigned *kept = made(ANY(5) | 1).at;
    CHECK(kept[0] != 0);
    return 0;
}
