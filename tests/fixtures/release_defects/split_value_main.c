#include "defect.h"
extern unsigned level;
unsigned is_low(void);
int main(void)
{
    level = ANY(9);
    CHECK(is_low() == 1);
    return 0;
}
