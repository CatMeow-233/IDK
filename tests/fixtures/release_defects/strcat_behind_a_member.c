#include "defect.h"
#include <string.h>
struct record { char name[4]; char kind; char spare; };
int main(void)
{
    struct record record = {{'a', 'b', 'c', 0}, 7, 7};
    if (ANY(3) != 3)
        record.name[2] = 0;
    strcat(record.name, "d");
    CHECK(record.kind == 7);
    return 0;
}
