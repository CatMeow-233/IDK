#ifndef M_H
#define M_H

#include <stdbool.h>

enum quality { POOR, FAIR, GOOD };

struct sensor {
    bool valid : 1;
    enum quality quality : 2;
    unsigned percent : 7;
};

unsigned load(const struct sensor *sensor);

#endif
