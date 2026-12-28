#include "m.h"
int main(void)
{
    return m_run(1, 4) != 8 || m_run(9, 4) != 0 || m_report(0, 10) != 2;
}
