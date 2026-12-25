#include "w.h"
enum mode { OFF, ON };
unsigned w_is_on(int number)
{
    enum mode now = number;
    return now == ON;
}
