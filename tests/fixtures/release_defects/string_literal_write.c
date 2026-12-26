#include "defect.h"
int main(void)
{
    char *digits = "01234567";
    digits[ANY(3) & 7] = '0';
    CHECK(digits[8] == 0);
    return 0;
}
