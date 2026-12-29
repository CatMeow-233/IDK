#include <assert.h>
#include <stdarg.h>
#include "m.h"

int main(void)
{
    int marks[3] = {90, 20, 30}, total = 0;
    assert(above(marks, &total) >= 0 && total == 140);
    return 0;
}
