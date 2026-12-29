#include "m.h"

int days_of(enum month_kind kind, int leap)
{
    switch (kind) {
    case SHORT_MONTH:
        return 30;
    case LONG_MONTH:
        return 31;
    case FEBRUARY:
        return leap ? 28 : 29;
    }
    return 0;
}
