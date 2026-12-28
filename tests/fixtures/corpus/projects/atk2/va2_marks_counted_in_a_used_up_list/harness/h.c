#include <assert.h>
#include <stdarg.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int marks[3] = {0, 0, 0}, total = 0;
    __CPROVER_havoc_object(marks);
    for (int i = 0; i < 3; i++)
        LEANC_ASSUME(marks[i] >= 0 && marks[i] <= 100);
    int count = above(marks, &total);
    LEANC_REACH("called");
    assert(total == marks[0] + marks[1] + marks[2]);
    assert(count == (marks[0] > 80) + (marks[1] > 80) + (marks[2] > 80));
    return 0;
}
