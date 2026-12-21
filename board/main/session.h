#pragma once
#include "motion.h"

typedef struct {
    int fd;
    bool usb;
    bool (*transfer)(int fd, void *data, size_t length, bool sending);
    uint32_t (*challenge)(void);
} Link;

// Scan into private storage. Only the owner may receive into the live packet buffer.
bool read_header(Link *link, uint8_t header[HEADER]);
bool receive_job(Link *link, const uint8_t header[HEADER], uint8_t *job, uint32_t recent, Controller *next);
