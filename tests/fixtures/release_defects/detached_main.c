#include "defect.h"
extern unsigned level;
unsigned is_high(void);
int main(void)
{
    level = ANY(9);
    CHECK(is_high() == 0);
    return 0;
}
