#ifndef M_H
#define M_H

struct pixel {
    unsigned red : 5, green : 6;
};

struct pixel pixel_of(float share);

#endif
