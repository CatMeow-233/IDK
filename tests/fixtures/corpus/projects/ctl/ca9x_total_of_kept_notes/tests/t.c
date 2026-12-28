#include "m.h"
static int more(int value)
{
    return value + 1;
}

int main(void)
{
    return m_total(more, 3) != 7 || m_total(more, 0) != 0;
}
