#include <assert.h>
#include "w.h"
int main(void)
{
    struct leaf one = {0}, spare = {0};
    visit(tagged(&one, 0), &spare);
    assert(one.hits == 0 && spare.hits == 1);
    return 0;
}
