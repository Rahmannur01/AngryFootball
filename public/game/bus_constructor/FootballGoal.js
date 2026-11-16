class FootballGoal {
    constructor(scene, {
        x = 2250,
        y = 820,
        texture = 'FootballGoal',
        scaleX = 0.25,
        scaleY = 0.20,
        depth = 12
    } = {}) {
        this.scene = scene;

        // Matter places a fromVerts body around the polygon's center of mass.
        // Compensate for it so the collider stays aligned with the source image.
        const textureWidth = 794;
        const textureHeight = 963;
        const colliderCenterX = 463.815976;
        const colliderCenterY = 432.779756;
        const colliderShiftLeft = 40;
        const colliderLiftY = 45;
        this.bodyOffsetX = (
            colliderCenterX - colliderShiftLeft - textureWidth * 0.62
        ) * scaleX;
        this.bodyOffsetY = (
            colliderCenterY - colliderLiftY - textureHeight / 2
        ) * scaleY;

        // Vertical scoring sensor just behind the front goal post.
        const sensorLeft = 170;
        const sensorRight = 250;
        const sensorTop = 75;
        const sensorBottom = textureHeight;
        this.goalLineOffsetX = (
            sensorLeft - textureWidth * 0.62
        ) * scaleX;
        this.goalLineX = x + this.goalLineOffsetX;
        this.sensorOffsetX = (
            (sensorLeft + sensorRight) / 2 - textureWidth * 0.62
        ) * scaleX;
        this.sensorOffsetY = (
            (sensorTop + sensorBottom) / 2 - textureHeight / 2
        ) * scaleY;

        this.sprite = scene.matter.add.image(
            x + this.bodyOffsetX,
            y + this.bodyOffsetY,
            texture,
            null,
            {
                isStatic: true,
                isSensor: false,
                friction: 0.1,
                restitution: 0,
                frictionStatic: 0.5,
                density: 0.001,
                slop: 0.05,
                ignoreGravity: false,
                frictionAir: 0.01,
                sleepThreshold: 60,

                shape: {
                    type: 'fromVerts',
                    verts: [
                        { x: 93.75, y: 15 },
                        { x: 160, y: 13.75 },
                        { x: 432.5, y: 247.5 },
                        { x: 741.25, y: 920 },
                        { x: 695, y: 920 },
                        { x: 406.25, y: 276.25 }
                    ]
                },

                collisionFilter: {
                    group: 0,
                    category: 1,
                    mask: 0xffffffff
                }
            }
        );

        this.sprite
            .setName('FootballGoal')
            .setAlpha(1)
            .setDepth(depth)
            .setScale(scaleX, scaleY)
            .setAngle(0)
            .setVisible(true)
            .setBlendMode(0)
            .setScrollFactor(1, 1)
            .setOrigin(
                (colliderCenterX - colliderShiftLeft) / textureWidth,
                (colliderCenterY - colliderLiftY) / textureHeight
            )
            .setFlipX(false)
            .setFlipY(false);

        this.sensor = scene.matter.add.rectangle(
            x + this.sensorOffsetX,
            y + this.sensorOffsetY,
            (sensorRight - sensorLeft) * scaleX,
            (sensorBottom - sensorTop) * scaleY,
            {
                label: 'FootballGoalSensor',
                isStatic: true,
                isSensor: true,
                collisionFilter: {
                    group: 0,
                    category: 1,
                    mask: 0xffffffff
                }
            }
        );
        this.sensor.dealsImpactDamage = false;
    }

    setPosition(x, y) {
        this.sprite.setPosition(
            x + this.bodyOffsetX,
            y + this.bodyOffsetY
        );
        Phaser.Physics.Matter.Matter.Body.setPosition(this.sensor, {
            x: x + this.sensorOffsetX,
            y: y + this.sensorOffsetY
        });
        this.goalLineX = x + this.goalLineOffsetX;
        return this;
    }

    hasBallCrossedLine(ballBody) {
        const ballLeftEdge = ballBody?.bounds?.min?.x;
        const ballTopEdge = ballBody?.bounds?.min?.y;
        const ballCenterY = ballBody?.position?.y;
        const horizontalVelocity = ballBody?.velocity?.x;
        const sensorTopEdge = this.sensor?.bounds?.min?.y;
        const sensorBottomEdge = this.sensor?.bounds?.max?.y;

        const isMovingIntoGoal = Number.isFinite(horizontalVelocity) &&
            horizontalVelocity > 0;
        const isInsideGoalMouth = [
            ballTopEdge,
            ballCenterY,
            sensorTopEdge,
            sensorBottomEdge
        ].every(Number.isFinite) &&
            ballTopEdge >= sensorTopEdge &&
            ballCenterY <= sensorBottomEdge;

        return Number.isFinite(ballLeftEdge) &&
            ballLeftEdge >= this.goalLineX &&
            isMovingIntoGoal &&
            isInsideGoalMouth;
    }

    destroy() {
        if (this.sensor) {
            this.scene.matter.world.remove(this.sensor);
            this.sensor = null;
        }
        this.sprite.destroy();
    }
}
