#include "m.h"
int main(void)
{
    return m_score(3, 1) != 1 || m_score(2, 1) != 1 || m_score(3, 0) != 0;
}
