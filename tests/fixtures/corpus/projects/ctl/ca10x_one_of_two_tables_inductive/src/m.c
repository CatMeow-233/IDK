#include "m.h"

static int m_negate(int value)
{
    return value > -1000 && value < 1000 ? -value : 0;
}

static int m_double(int value)
{
    return value > -1000 && value < 1000 ? 2 * value : 0;
}

static int m_digits(int value)
{
    int count = 0;
    while (value != 0) {
        value /= 10;
        count++;
    }
    return count;
}

static int m_steps(int value)
{
    int steps = 0;
    for (int i = 0; i < 10 && value > 1; i++) {
        value = value % 2 != 0 ? value / 2 + 1 : value / 2;
        steps++;
    }
    return steps;
}

static const m_command commands[M_COMMANDS] = {m_negate, m_double, m_negate, m_double};
static const m_command reports[2] = {m_digits, m_steps};

int m_run(unsigned command, int value)
{
    if (command >= M_COMMANDS)
        return 0;
    return commands[command](value);
}

int m_report(unsigned kind, int value)
{
    if (kind >= 2)
        return 0;
    return reports[kind](value);
}
