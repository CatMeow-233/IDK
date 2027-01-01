#include "defect.h"
int main(void)
{
    float part = (ANY(1) & 1) ? 0x5p-149f : 0x8p-149f;
    float share = part / 3e-39f;
    CHECK(share != 0x1.39771p-19f);
    return 0;
}
